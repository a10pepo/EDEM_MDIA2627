-- Comprobar la base de datos activa
-- Muestra el nombre de la base de datos de la sesión. Debe ser Practica1SQL.
SELECT current_database();

-- Crear la tabla de departamentos
-- Cada departamento tiene un ID autogenerado y un nombre obligatorio.
CREATE TABLE departamentos (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre text NOT NULL
);

-- Crear la tabla de empleados
-- La clave foránea vincula al empleado con su departamento y admite NULL.
CREATE TABLE empleados (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre text NOT NULL,
    email text NOT NULL,
    salario numeric(10, 2) NOT NULL,
    departamento_id integer REFERENCES departamentos (id)
);

-- Crear la tabla de proyectos
-- Cada proyecto tiene una fecha de inicio y debe pertenecer a un departamento.
CREATE TABLE proyectos (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre text NOT NULL,
    fecha_inicio date NOT NULL,
    departamento_id integer NOT NULL REFERENCES departamentos (id)
);

-- Insertar los departamentos
-- Carga los cuatro departamentos y muestra sus IDs para usarlos en las siguientes inserciones.
INSERT INTO departamentos (nombre)
VALUES ('Ventas'), ('Tecnología'), ('Legal'), ('I+D')
RETURNING id, nombre;

-- Insertar los empleados
-- Asigna a Ana y Luis a Tecnología, a Marta y Pablo a Ventas y deja a Sara sin departamento.
INSERT INTO empleados (nombre, email, salario, departamento_id)
VALUES
    ('Ana',   'ana@empresa.com',   52000, 2),
    ('Luis',  'luis@empresa.com',  38000, 2),
    ('Marta', 'marta@empresa.com', 45000, 1),
    ('Pablo', 'pablo@empresa.com', 31000, 1),
    ('Sara',  'sara@empresa.com',  29000, NULL);

-- Insertar los proyectos
-- Asigna Web nueva y App móvil a Tecnología y Campaña de verano a Ventas.
INSERT INTO proyectos (nombre, fecha_inicio, departamento_id)
VALUES
    ('Web nueva',         '2026-09-01', 2),
    ('App móvil',         '2026-11-15', 2),
    ('Campaña de verano', '2027-05-01', 1);

-- Comprobar que Sara está sin departamento
-- Busca directamente en empleados las filas con departamento_id igual a NULL mediante IS NULL.
SELECT nombre, departamento_id
FROM empleados
WHERE departamento_id IS NULL;

-- INNER JOIN de empleados y departamentos
-- Devuelve las cuatro filas con coincidencia entre un empleado y su departamento.
SELECT e.nombre AS empleado, d.nombre AS departamento
FROM empleados AS e
INNER JOIN departamentos AS d
    ON e.departamento_id = d.id
ORDER BY e.id;

-- LEFT JOIN de empleados y departamentos
-- Conserva los cinco empleados. El departamento de Sara aparece como NULL.
SELECT e.nombre AS empleado, d.nombre AS departamento
FROM empleados AS e
LEFT JOIN departamentos AS d
    ON e.departamento_id = d.id
ORDER BY e.id;

-- FULL OUTER JOIN de empleados y departamentos
-- Devuelve siete filas, incluidas Sara sin departamento y Legal e I+D sin empleados.
SELECT e.nombre AS empleado, d.nombre AS departamento
FROM empleados AS e
FULL OUTER JOIN departamentos AS d
    ON e.departamento_id = d.id
ORDER BY e.id NULLS LAST, d.id;

-- Empleados sin departamento mediante LEFT JOIN
-- Filtra las filas en las que el JOIN no encontró un departamento. Devuelve a Sara.
SELECT e.nombre AS empleado
FROM empleados AS e
LEFT JOIN departamentos AS d
    ON e.departamento_id = d.id
WHERE d.id IS NULL;

-- Departamentos sin empleados mediante FULL OUTER JOIN
-- Filtra las filas en las que falta el empleado. Devuelve Legal e I+D.
SELECT d.nombre AS departamento
FROM empleados AS e
FULL OUTER JOIN departamentos AS d
    ON e.departamento_id = d.id
WHERE e.id IS NULL
ORDER BY d.id;